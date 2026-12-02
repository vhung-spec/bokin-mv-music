import { useState } from 'react'
import { api } from '../api'
import { useProject } from '../project'
import { Modal } from '../util'

/** Nhập nhiều clip tải từ Google Flow: tự gắn vào cảnh theo mã Cxx trong tên tệp (hoặc chọn tay). */
export default function FlowImportDialog({ onClose }: { onClose: () => void }) {
  const ctx = useProject()
  const scenes = ctx.state.scenes.filter((s) => s.approved_image_id)
  const [rows, setRows] = useState<{ file: File; sid: string; state: string }[]>([])
  const [busy, setBusy] = useState(false)
  const guess = (name: string, i: number) => {
    const n = name.toLowerCase()
    const byId = scenes.find((s) => n.includes(s.id.toLowerCase()))
    if (byId) return byId.id
    const m = n.match(/(?:^|[^a-z])c(?:anh)?[ _-]?0*(\d{1,3})(?!\d)/)
    if (m) {
      const s = ctx.state.scenes.find((x) => +x.number === +m[1])
      if (s?.approved_image_id) return s.id
    }
    const free = scenes.filter((s) => !s.approved_clip_id)
    return (free[i] ?? scenes[i])?.id ?? ''
  }
  const pick = (files: FileList | null) => {
    if (!files) return
    const list = Array.from(files).sort((a, b) => a.name.localeCompare(b.name, 'vi', { numeric: true }))
    setRows(list.map((f, i) => ({ file: f, sid: guess(f.name, i), state: '' })))
  }
  const run = async () => {
    setBusy(true)
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i]
      if (!r.sid) continue
      const sc = ctx.state.scenes.find((s) => s.id === r.sid)
      setRows((x) => x.map((y, k) => (k === i ? { ...y, state: 'Đang tải…' } : y)))
      try {
        const st = await api.uploadClip(ctx.pid, r.sid, r.file, sc?.approved_image_id ?? null)
        ctx.setState(st)
        setRows((x) => x.map((y, k) => (k === i ? { ...y, state: '✓ Đã nhập' } : y)))
      } catch (e: any) {
        setRows((x) => x.map((y, k) => (k === i ? { ...y, state: `✗ ${e.message}` } : y)))
      }
    }
    setBusy(false)
  }
  const done = rows.length > 0 && rows.every((r) => r.state.startsWith('✓') || !r.sid)
  return (
    <Modal title="Nhập clip từ Google Flow" onClose={onClose} wide>
      <p className="muted small">
        Chọn các tệp MP4 đã tải từ Flow. Đặt tên tệp bắt đầu bằng mã cảnh (C05.mp4, C05_ban2.mp4…) để app tự gắn đúng cảnh;
        clip được gắn với <b>ảnh đã duyệt hiện tại</b> của cảnh. Sau khi nhập, chọn bản dùng ở tab Chuyển động như clip AI thường.
      </p>
      <input type="file" accept="video/*" multiple onChange={(e) => pick(e.target.files)} disabled={busy} />
      {rows.length > 0 && (
        <table className="table small">
          <thead><tr><th>Tệp</th><th>Cảnh</th><th>Trạng thái</th></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                <td>{r.file.name} <span className="muted">({(r.file.size / 1e6).toFixed(1)} MB)</span></td>
                <td>
                  <select value={r.sid} disabled={busy} onChange={(e) => setRows((x) => x.map((y, k) => (k === i ? { ...y, sid: e.target.value } : y)))}>
                    <option value="">— bỏ qua —</option>
                    {scenes.map((s) => <option key={s.id} value={s.id}>C{s.number} · {s.label}{s.approved_clip_id ? ' (đã có clip)' : ''}</option>)}
                  </select>
                </td>
                <td className={r.state.startsWith('✗') ? 'error' : r.state.startsWith('✓') ? 'ok' : ''}>{r.state}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="row-end">
        <button className="ghost" onClick={onClose}>{done ? 'Đóng' : 'Hủy'}</button>
        <button className="primary" disabled={busy || !rows.some((r) => r.sid) || done} onClick={run}>
          {busy ? 'Đang nhập…' : `Nhập ${rows.filter((r) => r.sid).length} clip`}
        </button>
      </div>
    </Modal>
  )
}
