import { useEffect, useState } from 'react'
import { api } from '../api'
import { useProject } from '../project'
import type { AuditRow } from '../types'
import { fmt, timeAgo, usePlayback } from '../util'

/** Góp ý theo mốc thời gian (người duyệt cũng được viết) + nhật ký thao tác của dự án. */
export default function CommentsPanel({ onClose }: { onClose: () => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const [tab, setTab] = useState<'gop-y' | 'nhat-ky'>('gop-y')
  const [showDone, setShowDone] = useState(false)
  const [text, setText] = useState('')
  const [atTime, setAtTime] = useState(true)
  const [audit, setAudit] = useState<AuditRow[] | null>(null)
  const scenes = ctx.state.scenes
  const sceneAt = (t: number) => scenes.find((s) => t >= s.start && t < s.end) ?? null
  const num = (sid: string | null) => scenes.find((s) => s.id === sid)?.number
  const comments = [...(ctx.state.comments ?? [])]
    .filter((c) => showDone || c.status === 'open')
    .sort((a, b) => (a.t ?? 1e9) - (b.t ?? 1e9) || a.created_at.localeCompare(b.created_at))
  useEffect(() => {
    if (tab === 'nhat-ky') api.audit(ctx.pid).then(setAudit).catch(() => setAudit([]))
  }, [tab, ctx.pid, ctx.state.project.updated_at])
  const add = async () => {
    const t = atTime ? Math.round(pb.time * 100) / 100 : null
    const sid = t !== null ? sceneAt(t)?.id ?? null : ctx.selected
    const r = await ctx.run(api.addComment(ctx.pid, text, sid, t), 'Đã gửi góp ý')
    if (r) setText('')
  }
  const open = ctx.state.comments?.filter((c) => c.status === 'open').length ?? 0
  return (
    <div className="drawer">
      <div className="drawer-head">
        <div className="seg">
          <button className={tab === 'gop-y' ? 'on' : ''} onClick={() => setTab('gop-y')}>Góp ý ({open})</button>
          <button className={tab === 'nhat-ky' ? 'on' : ''} onClick={() => setTab('nhat-ky')}>Nhật ký</button>
        </div>
        <button className="ghost" onClick={onClose}>✕</button>
      </div>
      {tab === 'gop-y' && (
        <>
          <div className="comment-new">
            <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="Ví dụ: chỗ này ánh sáng hơi tối, mặt mẹ khác cảnh trước…" />
            <div className="row-between">
              <label className="small inline">
                <input type="checkbox" checked={atTime} onChange={(e) => setAtTime(e.target.checked)} /> Gắn mốc {fmt(pb.time)}
                {atTime && sceneAt(pb.time) && <> (cảnh {sceneAt(pb.time)!.number})</>}
              </label>
              <button className="primary" disabled={!text.trim()} onClick={add}>Gửi góp ý</button>
            </div>
          </div>
          <label className="small inline"><input type="checkbox" checked={showDone} onChange={(e) => setShowDone(e.target.checked)} /> Hiện cả góp ý đã xử lý</label>
          <div className="jobs">
            {comments.length === 0 && <p className="muted">Chưa có góp ý {showDone ? '' : 'đang mở'}.</p>}
            {comments.map((c) => (
              <div key={c.id} className={`comment ${c.status}`}>
                <div className="job-top">
                  {c.t !== null ? (
                    <button className="ghost small tc" onClick={() => { pb.seek(c.t!); if (c.scene_id) ctx.select(c.scene_id, false) }}>▶ {fmt(c.t)}</button>
                  ) : <span className="muted small">chung</span>}
                  {c.scene_id && <span className="tag">Cảnh {num(c.scene_id) ?? '?'}</span>}
                  <b className="small">{c.username}</b>
                  <span className="muted small">{timeAgo(c.created_at)}</span>
                </div>
                <div className="comment-text">{c.text}</div>
                <div className="row-between small">
                  {c.status === 'resolved' ? <span className="ok">✓ {c.resolved_by ?? ''} đã xử lý</span> : <span />}
                  <button className="ghost small" onClick={() => ctx.run(api.setComment(c.id, c.status === 'open' ? 'resolved' : 'open'))}>
                    {c.status === 'open' ? 'Đánh dấu đã xử lý' : 'Mở lại'}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </>
      )}
      {tab === 'nhat-ky' && (
        <div className="jobs">
          <p className="muted small">Ai đã làm gì, lúc nào (chỉ ghi thao tác thành công).</p>
          {audit === null && <p className="muted">Đang tải…</p>}
          {audit?.length === 0 && <p className="muted">Chưa có thao tác nào được ghi (hoặc máy chủ chưa bật đăng nhập).</p>}
          <table className="table small">
            <tbody>
              {audit?.map((a) => (
                <tr key={a.id}>
                  <td className="muted" title={new Date(a.at).toLocaleString('vi-VN')}>{timeAgo(a.at)}</td>
                  <td><b>{a.username ?? '—'}</b></td>
                  <td>{a.action}{a.scene_id && num(a.scene_id) ? <span className="muted"> · cảnh {num(a.scene_id)}</span> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
