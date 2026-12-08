import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import type { InboxItem, ProjectSummary } from '../types'
import { fmt, timeAgo, useToast } from '../util'
import { UserMenu, useAuth } from '../auth'

export const GENRES = ['Bolero', 'Nhạc trữ tình', 'Nhạc quê hương', 'Ballad', 'Nhạc cách mạng', 'Pop', 'Nhạc thiếu nhi', 'Khác']
export const REGIONS = ['Nam Bộ (miền Tây)', 'Nam Bộ (Sài Gòn)', 'Bắc Bộ (đồng bằng)', 'Hà Nội', 'Miền Trung', 'Huế', 'Tây Nguyên', 'Vùng cao phía Bắc', 'Không xác định']
export const ERAS = ['Hiện đại (2020s)', 'Thập niên 2000', 'Thập niên 1990', 'Thời bao cấp (1975–1986)', 'Trước 1975', 'Đan xen hiện tại – quá khứ']
export const STYLES = ['Điện ảnh chân thực, màu phim ấm', 'Phim nhựa hoài cổ, hạt nhiễu nhẹ', 'Tranh màu nước', 'Tươi sáng, nhiều nắng', 'Trầm, tông lạnh, nhiều sương']
// 1.5: app không hát nhép nữa -> "Một ca sĩ" (dự án cũ "Một ca sĩ hát nhép" vẫn mở và vẫn là chế độ một ca sĩ)
export const MV_TYPES = ['Một ca sĩ', 'Kể chuyện', 'Phong cảnh']

export default function Home() {
  const [list, setList] = useState<ProjectSummary[] | null>(null)
  const [form, setForm] = useState({ title: '', idea: '', genre: 'Bolero', mv_type: 'Một ca sĩ', setting: '', region: REGIONS[0], era: ERAS[0], visual_style: STYLES[0] })
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const importRef = useRef<HTMLInputElement>(null)
  const auth = useAuth()
  const doImport = async (f: File) => {
    setBusy(true)
    try {
      const st = await api.importProject(f)
      toast('Đã nhập dự án', 'ok')
      window.location.hash = `#/p/${st.project.id}/duyet`
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const [inbox, setInbox] = useState<InboxItem[] | null>(null)
  const load = () => {
    api.projects().then(setList).catch((e) => toast(e.message, 'error'))
    api.inbox().then((r) => setInbox(r.items)).catch(() => setInbox([]))
  }
  useEffect(() => {
    load()
  }, [])

  const create = async () => {
    if (!form.title.trim()) return toast('Hãy nhập tên bài hát', 'error')
    setBusy(true)
    try {
      const st = await api.createProject(form.title, form)
      window.location.hash = `#/p/${st.project.id}/bai-hat`
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy(false)
    }
  }
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setForm({ ...form, [k]: e.target.value })

  return (
    <div className="home">
      <header className="topbar">
        <div className="brand">
          <span className="logo">▶</span> BOKIN MV Studio
        </div>
        <span className="grow" />
        <button className="ghost" disabled={busy || !auth.canEdit} onClick={() => importRef.current?.click()}>Mở gói dự án (.bokin.zip)…</button>
        <input ref={importRef} type="file" accept=".zip" hidden onChange={(e) => e.target.files?.[0] && doImport(e.target.files[0])} />
        <a className="btn ghost" href="#/anh-bia">Ảnh bìa YouTube</a>
        <a className="btn ghost" href="#/thong-ke">Số liệu thí điểm</a>
        <a className="btn ghost" href="#/cai-dat">Cài đặt dịch vụ</a>
        <UserMenu />
      </header>
      <main className="home-main">
        <section className="card inbox">
          <h2>Việc đang chờ {auth.user ? <span className="muted small">của {auth.user.display_name} ({auth.user.role_name})</span> : null}</h2>
          {inbox === null && <p className="muted">Đang tải…</p>}
          {inbox?.length === 0 && <p className="muted">Không có việc nào đang chờ.</p>}
          <ul className="inbox-list">
            {inbox?.slice(0, 14).map((i, k) => (
              <li key={k} className={`inbox-item p${i.priority}`}>
                <a href={i.href}>
                  <b>{i.title}</b>
                  <span className="muted small"> · {i.project_name}</span>
                  {i.detail && <div className="small muted">{i.detail}</div>}
                </a>
                <span className={`tag ${i.for === 'duyet' ? 'blue' : ''}`}>{i.for === 'duyet' ? 'Người duyệt' : i.for === 'clip' ? 'Người làm clip' : 'Người dựng'}</span>
              </li>
            ))}
          </ul>
          {inbox && inbox.length > 0 && (
            <a className="btn primary" href={inbox[0].href}>Mở việc đầu tiên →</a>
          )}
        </section>
        {auth.canEdit && <section className="card new-project">
          <h2>Tạo dự án MV mới</h2>
          <p className="muted">Bắt đầu từ một ý tưởng ngắn. Có thể tải nhạc ngay hoặc để sau.</p>
          <label>Tên bài hát<input value={form.title} onChange={set('title')} placeholder="Ví dụ: Mẹ Ơi Con Về" /></label>
          <label>Ý tưởng (tiếng Việt)
            <textarea rows={3} value={form.idea} onChange={set('idea')} placeholder="MV bolero kể về người con xa quê trở về thăm mẹ" />
          </label>
          <div className="grid2">
            <label>Thể loại nhạc<select value={form.genre} onChange={set('genre')}>{GENRES.map((g) => <option key={g}>{g}</option>)}</select></label>
            <label>Loại MV<select value={form.mv_type} onChange={set('mv_type')}>{MV_TYPES.map((g) => <option key={g}>{g}</option>)}</select></label>
            <label>Vùng miền<select value={form.region} onChange={set('region')}>{REGIONS.map((g) => <option key={g}>{g}</option>)}</select></label>
            <label>Thời kỳ<select value={form.era} onChange={set('era')}>{ERAS.map((g) => <option key={g}>{g}</option>)}</select></label>
          </div>
          <label>Bối cảnh<input value={form.setting} onChange={set('setting')} placeholder="Làng quê ven sông, mùa gặt" /></label>
          <label>Phong cách hình ảnh<select value={form.visual_style} onChange={set('visual_style')}>{STYLES.map((g) => <option key={g}>{g}</option>)}</select></label>
          <button className="primary big" disabled={busy} onClick={create}>Tạo dự án</button>
        </section>}
        <section className="projects">
          <h2>Dự án gần đây</h2>
          {list === null && <p className="muted">Đang tải…</p>}
          {list?.length === 0 && <p className="muted">Chưa có dự án nào.</p>}
          <div className="project-grid">
            {list?.map((p) => (
              <a key={p.id} className="project-card" href={`#/p/${p.id}/${p.scene_count ? (p.approved_images >= p.scene_count ? 'duyet' : 'kich-ban/canh') : 'bai-hat'}`}>
                <div className="thumb">{p.thumb ? <img src={p.thumb} alt="" /> : <span>{p.brief.genre}</span>}</div>
                <div className="pc-body">
                  <b>{p.name}</b>
                  <span className="muted small">{p.brief.idea}</span>
                  <span className="small">
                    {p.duration ? fmt(p.duration, false) : 'chưa có nhạc'} · {p.scene_count} cảnh · {p.approved_images} ảnh duyệt{p.approved_clips ? ` · ${p.approved_clips} clip` : ''}
                  </span>
                  <span className="muted small">Sửa lần cuối {timeAgo(p.updated_at)}</span>
                </div>
              </a>
            ))}
          </div>
        </section>
      </main>
    </div>
  )
}
